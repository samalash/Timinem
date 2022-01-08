const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');
const { MessageEmbed } = require('discord.js');


module.exports = {
	data: new SlashCommandBuilder()
		.setName('queue')
		.setDescription('Displays the song queue.'),
	async execute(interaction) {
        function serverQueue() { return queue.get(interaction.guildId); }
        const memberVoiceChannel = interaction.member.voice.channel;

        const serverIcon = interaction.guild.iconURL();

        if (!serverQueue()){
            await interaction.reply({content:':x: I must be in a voice channel to use this command.', ephemeral:false});
        }else if((memberVoiceChannel && (serverQueue().voiceChannel.id != memberVoiceChannel.id)) || !memberVoiceChannel){
            await interaction.reply({content:':x: You must be in my voice channel to use this command.', ephemeral:false});
        }else if(serverQueue().songs.length < 1){
                await interaction.reply({content:":x: There's nothing in queue.", ephemeral:false});
    
    
        }else{
            const queueEmbed = new MessageEmbed()
        .setColor('#0099ff')
        .setTitle('Song Queue')
        .setAuthor({ name: interaction.guild.name, iconURL: serverIcon })
        .addFields(
            { name: 'Regular field title', value: 'Some value here' },
            { name: '\u200B', value: '\u200B' },
            { name: 'Inline field title', value: 'Some value here', inline: true },
            { name: 'Inline field title', value: 'Some value here', inline: true },
        )
        .addField('Inline field title', 'Some value here', true)
        .setImage('https://i.imgur.com/AfFp7pu.png')
        .setTimestamp()
        .setFooter({ text: 'Some footer text here', iconURL: 'https://i.imgur.com/AfFp7pu.png' });


        interaction.reply({ embeds: [queueEmbed] });

            }
            
        
        
		
	},
};