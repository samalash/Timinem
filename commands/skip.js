const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');

module.exports = {
	data: new SlashCommandBuilder()
		.setName('skip')
		.setDescription('Skips the current song.'),
	async execute(interaction) {

        const memberVoiceChannel = interaction.member.voice.channel;

        if (!queue.get(interaction.guildId)){
            await interaction.reply({content:':x: I must be in a voice channel to use this command.', ephemeral:false});
        }else if((memberVoiceChannel && (queue.get(interaction.guildId).voiceChannel.id != memberVoiceChannel.id)) || !memberVoiceChannel){
            await interaction.reply({content:':x: You must be in my voice channel to use this command.', ephemeral:false});
            //console.log("Member channel id: " + memberVoiceChannel.id);
            //console.log("Bot channel id: " + queue.get(interaction.guildId).voiceChannel.id);
        } else{
            const { player } = require('./play.js');
            
            if (queue.get(interaction.guildId).songs.length < 1){
                await interaction.reply({content:':x: There are no songs to skip.', ephemeral:false});
            } else{
                if (queue.get(interaction.guildId).loop == "queue"){
                    queue.get(interaction.guildId).songs.push(queue.get(interaction.guildId).songs[0]);
                }
                player.stop();
                await interaction.reply({content:':track_next: Song skipped.', ephemeral:false});
            }
            
            
        }
		
	},
};